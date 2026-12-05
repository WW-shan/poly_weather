#!/usr/bin/env bash
# Read-only VPS preflight for the lean public-data collector.
set -euo pipefail

if [ "${POLYWEATHER_LEGACY_PYTHON_PREFLIGHT:-0}" != "1" ]; then
  echo "This preflight targets the historical Python research collector."
  echo "It is not installed or running; the current collector is rust/collector."
  echo "Set POLYWEATHER_LEGACY_PYTHON_PREFLIGHT=1 to run the legacy checks anyway."
  exit 0
fi

ROOT="${1:-/opt/poly_weather}"
ENV_FILE="${POLY_ENV_FILE:-/etc/poly-weather.env}"
if [ -x "$ROOT/.venv/bin/python3" ]; then
  PY="$ROOT/.venv/bin/python3"
else
  PY="$(command -v python3 || true)"
fi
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
if [ -x "$ROOT/.venv/bin/python3" ]; then
  ok "venv python $PY"
else
  warn "no project venv; using $PY for read-only diagnostics"
fi

echo "== python deps =="
if [ -n "$PY" ] && [ -x "$PY" ]; then
  if (cd "$ROOT/scripts" && "$PY" -c 'import requests, websockets; import research_collector' 2>/dev/null); then
    ok "collector Python dependencies import"
  else
    bad "collector dependencies missing; run .venv/bin/pip install -r requirements.txt"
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

echo "== collector =="
if [ -n "$PY" ] && [ -x "$PY" ]; then
  if (cd "$ROOT" && "$PY" scripts/research_collector.py status >/tmp/polyweather-status.json); then
    if (cd "$ROOT" && "$PY" - <<'PY'
import json
from pathlib import Path
s = json.loads(Path('data/lake/STATE.json').read_text())
l = json.loads(Path('data/lake/l2_status.json').read_text())
workers = sorted((s.get('workers') or {}))
lane = s.get('lane') or {}
ok = (workers == ['l2', 'recorder', 'sweeper']
      and lane.get('weather_probabilities') is False
      and lane.get('wallet_sync') is False
      and l.get('status') in {'running', 'starting'})
print(f"collector={s.get('status')} l2={l.get('status')} "
      f"ready={l.get('ready_tokens')}/{l.get('registered_tokens')} "
      f"workers={workers}")
raise SystemExit(0 if ok else 1)
PY
    ); then
      ok "lean collector lane and L2 status"
    else
      bad "collector workers/lane/L2 status do not match the lean profile"
    fi
  else
    bad "research_collector status failed"
  fi
fi

echo "== market tape =="
if [ -n "$PY" ] && [ -x "$PY" ] && tape_out="$(tape_check)"; then
  ok "$tape_out"
else
  bad "market tape stale/unavailable: $tape_out"
fi

echo "== production guard =="
if [ -e /etc/poly-weather/ALLOW_LIVE ]; then
  warn "ALLOW_LIVE is present, but this repository exposes no live service"
else
  ok "ALLOW_LIVE absent"
fi

echo
if [ "$FAIL" -eq 0 ]; then
  echo "PREFLIGHT: OK"
else
  echo "PREFLIGHT: FAILED"
fi
exit "$FAIL"
