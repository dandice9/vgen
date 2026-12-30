#!/usr/bin/env bash
# H3 Studio — one-shot bootstrap for a new PC.
#
#   curl -fsSL https://raw.githubusercontent.com/dandice9/vgen/main/bootstrap.sh | bash
#
# It clones the repo (if needed), finds the DGX MiniMax H3 endpoints on the
# local network, writes config.json, creates the venv and starts the web UI.
# No parameters required.
set -euo pipefail

REPO_URL="${REPO_URL:-https://github.com/dandice9/vgen.git}"
DIR="${DIR:-$HOME/vgen}"
API_KEY="${API_KEY:-sk-aikenx}"
UI_PORT="${UI_PORT:-8080}"
UI_HOST="${UI_HOST:-127.0.0.1}"
NO_START="${NO_START:-0}"

say() { printf '\033[1;36m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m!!\033[0m %s\n' "$*" >&2; }

# --- 1. get the project ------------------------------------------------------
if [ ! -f server.py ]; then
  if [ -d "$DIR/.git" ]; then
    say "updating $DIR"
    git -C "$DIR" pull --ff-only -q || true
  else
    say "cloning $REPO_URL -> $DIR"
    git clone -q "$REPO_URL" "$DIR"
  fi
  cd "$DIR"
fi
say "project: $(pwd)"

# --- 2. python ---------------------------------------------------------------
PY="$(command -v python3 || true)"
[ -n "$PY" ] || { warn "python3 not found"; exit 1; }
say "python: $($PY -V 2>&1)"

# --- 3. find the AI endpoints ------------------------------------------------
probe() { # host port -> model id (or empty)
  curl -s -m 2 -H "Authorization: Bearer ${API_KEY}" "http://$1:$2/v1/models" 2>/dev/null \
    | "$PY" -c 'import sys,json
try:
    d=json.load(sys.stdin); print(d["data"][0]["id"])
except Exception:
    pass' 2>/dev/null || true
}

subnet() {
  local ip=""
  if command -v ipconfig >/dev/null 2>&1; then
    local iface
    iface="$(route -n get default 2>/dev/null | awk '/interface:/{print $2}')"
    [ -n "$iface" ] && ip="$(ipconfig getifaddr "$iface" 2>/dev/null || true)"
  fi
  if [ -z "$ip" ] && command -v hostname >/dev/null 2>&1; then
    ip="$(hostname -I 2>/dev/null | awk '{print $1}')"
  fi
  [ -n "$ip" ] && echo "${ip%.*}" || true
}

VIDEO_HOST=""; VIDEO_PORT=""; IMAGE_HOST=""; IMAGE_PORT=""

classify() { # host port model
  local host="$1" port="$2" model="$3"
  case "$model" in
    *Image*|*image*) [ -z "$IMAGE_HOST" ] && { IMAGE_HOST="$host"; IMAGE_PORT="$port"; } ;;
    *)               [ -z "$VIDEO_HOST" ] && { VIDEO_HOST="$host"; VIDEO_PORT="$port"; } ;;
  esac
}

# 3a. explicit env overrides
if [ -n "${VIDEO_HOST_ENV:-}" ]; then VIDEO_HOST="$VIDEO_HOST_ENV"; VIDEO_PORT="${VIDEO_PORT_ENV:-8000}"; fi
if [ -n "${IMAGE_HOST_ENV:-}" ]; then IMAGE_HOST="$IMAGE_HOST_ENV"; IMAGE_PORT="${IMAGE_PORT_ENV:-8000}"; fi

# 3b. known hosts first
for h in 192.168.1.45 192.168.1.71; do
  [ -n "$VIDEO_HOST" ] && [ -n "$IMAGE_HOST" ] && break
  m="$(probe "$h" 8000)"
  [ -n "$m" ] && classify "$h" 8000 "$m"
done

# 3c. scan the local /24 on port 8000
if [ -z "$VIDEO_HOST" ] || [ -z "$IMAGE_HOST" ]; then
  NET="$(subnet)"
  if [ -n "$NET" ]; then
    say "scanning ${NET}.0/24:8000 for H3 endpoints"
    for i in $(seq 1 254); do
      h="${NET}.${i}"
      [ "$h" = "$VIDEO_HOST" ] || [ "$h" = "$IMAGE_HOST" ] && continue
      m="$(probe "$h" 8000)"
      [ -n "$m" ] && classify "$h" 8000 "$m"
      [ -n "$VIDEO_HOST" ] && [ -n "$IMAGE_HOST" ] && break
    done
  fi
fi

[ -n "$VIDEO_HOST" ] || warn "no video endpoint found (set VIDEO_HOST_ENV=...)"
[ -n "$IMAGE_HOST" ] || warn "no image endpoint found (set IMAGE_HOST_ENV=...)"
say "video: ${VIDEO_HOST:-?}:${VIDEO_PORT:-8000}"
say "image: ${IMAGE_HOST:-?}:${IMAGE_PORT:-8000}"

# --- 4. config.json ----------------------------------------------------------
"$PY" - "$VIDEO_HOST" "${VIDEO_PORT:-8000}" "$IMAGE_HOST" "${IMAGE_PORT:-8000}" "$API_KEY" "$UI_HOST" "$UI_PORT" <<'PY'
import json, sys
vhost, vport, ihost, iport, key, host, port = sys.argv[1:8]
cfg = {
    "video_url": f"http://{vhost or '192.168.1.45'}:{vport}",
    "image_url": f"http://{ihost or '192.168.1.71'}:{iport}",
    "api_key": key,
    "auth_user": "aiken",
    "auth_password": "aiken123",
    "outputs_dir": "outputs",
    "host": host,
    "port": int(port),
}
open("config.json", "w").write(json.dumps(cfg, indent=2) + "\n")
print("wrote config.json")
PY

# --- 5. venv -----------------------------------------------------------------
if [ ! -x .venv/bin/python ]; then
  say "creating .venv"
  "$PY" -m venv .venv
fi
say "installing requirements"
.venv/bin/pip install -q --upgrade pip >/dev/null 2>&1 || true
.venv/bin/pip install -q -r requirements.txt

# --- 6. health ---------------------------------------------------------------
say "checking endpoints"
.venv/bin/python cli.py health || true

# --- 7. run ------------------------------------------------------------------
echo
echo "  Web UI : http://${UI_HOST}:${UI_PORT}   (login aiken / aiken123)"
echo "  CLI    : .venv/bin/python cli.py video \"...\" --duration 4 --steps 10"
echo
if [ "$NO_START" = "1" ]; then
  echo "start with: .venv/bin/uvicorn server:app --host ${UI_HOST} --port ${UI_PORT}"
else
  say "starting web UI on ${UI_HOST}:${UI_PORT}"
  exec .venv/bin/uvicorn server:app --host "$UI_HOST" --port "$UI_PORT"
fi
