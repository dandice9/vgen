#!/usr/bin/env bash
# H3 Studio — one-shot setup script.
#
# Creates the venv, installs dependencies and writes config.json from the
# parameters you pass. Re-run it any time to change the endpoints.
#
# Usage:
#   ./setup.sh --video-host 192.168.1.45 --video-port 8000 \
#              --image-host 192.168.1.71 --image-port 8000 \
#              --api-key sk-aikenx --port 8080
#
# Every flag also reads an env var (VIDEO_HOST, VIDEO_PORT, IMAGE_HOST,
# IMAGE_PORT, API_KEY, UI_HOST, UI_PORT, OUTPUTS_DIR).
set -euo pipefail

cd "$(dirname "$0")"

VIDEO_HOST="${VIDEO_HOST:-192.168.1.45}"
VIDEO_PORT="${VIDEO_PORT:-8000}"
IMAGE_HOST="${IMAGE_HOST:-192.168.1.71}"
IMAGE_PORT="${IMAGE_PORT:-8000}"
API_KEY="${API_KEY:-sk-aikenx}"
AUTH_USER="${AUTH_USER:-aiken}"
AUTH_PASSWORD="${AUTH_PASSWORD:-aiken123}"
UI_HOST="${UI_HOST:-127.0.0.1}"
UI_PORT="${UI_PORT:-8080}"
OUTPUTS_DIR="${OUTPUTS_DIR:-outputs}"
START=0
SKIP_VENV=0

usage() {
  cat <<'EOF'
H3 Studio setup

  --video-host HOST    video server host        (default 192.168.1.45)
  --video-port PORT    video server port        (default 8000)
  --image-host HOST    image server host        (default 192.168.1.71)
  --image-port PORT    image server port        (default 8000)
  --api-key KEY        Bearer API key           (default sk-aikenx)
  --user USER          web UI login user        (default aiken)
  --password PASS      web UI login password    (default aiken123)
  --host HOST          web UI bind host         (default 127.0.0.1)
  --port PORT          web UI port              (default 8080)
  --outputs-dir DIR    where files are saved    (default outputs)
  --start              start the web UI after setup
  --skip-venv          do not create/install the venv
  -h, --help           show this help
EOF
}

while [ $# -gt 0 ]; do
  case "$1" in
    --video-host)  VIDEO_HOST="$2"; shift 2 ;;
    --video-port)  VIDEO_PORT="$2"; shift 2 ;;
    --image-host)  IMAGE_HOST="$2"; shift 2 ;;
    --image-port)  IMAGE_PORT="$2"; shift 2 ;;
    --api-key)     API_KEY="$2"; shift 2 ;;
    --user)        AUTH_USER="$2"; shift 2 ;;
    --password)    AUTH_PASSWORD="$2"; shift 2 ;;
    --host)        UI_HOST="$2"; shift 2 ;;
    --port)        UI_PORT="$2"; shift 2 ;;
    --outputs-dir) OUTPUTS_DIR="$2"; shift 2 ;;
    --start)       START=1; shift ;;
    --skip-venv)   SKIP_VENV=1; shift ;;
    -h|--help)     usage; exit 0 ;;
    *) echo "Unknown option: $1" >&2; usage; exit 1 ;;
  esac
done

echo "==> H3 Studio setup"
echo "    video : http://${VIDEO_HOST}:${VIDEO_PORT}"
echo "    image : http://${IMAGE_HOST}:${IMAGE_PORT}"
echo "    key   : ${API_KEY}"
echo "    login : ${AUTH_USER} / ${AUTH_PASSWORD}"
echo "    ui    : http://${UI_HOST}:${UI_PORT}"

# --- venv -------------------------------------------------------------------
if [ "$SKIP_VENV" -eq 0 ]; then
  if [ ! -x .venv/bin/python ]; then
    echo "==> creating .venv"
    python3 -m venv .venv
  fi
  echo "==> installing requirements"
  .venv/bin/pip install -q --upgrade pip >/dev/null 2>&1 || true
  .venv/bin/pip install -q -r requirements.txt
fi

# --- config.json ------------------------------------------------------------
mkdir -p "$OUTPUTS_DIR"
cat > config.json <<EOF
{
  "video_url": "http://${VIDEO_HOST}:${VIDEO_PORT}",
  "image_url": "http://${IMAGE_HOST}:${IMAGE_PORT}",
  "api_key": "${API_KEY}",
  "auth_user": "${AUTH_USER}",
  "auth_password": "${AUTH_PASSWORD}",
  "outputs_dir": "${OUTPUTS_DIR}",
  "host": "${UI_HOST}",
  "port": ${UI_PORT}
}
EOF
echo "==> wrote config.json"

# --- health check -----------------------------------------------------------
if [ -x .venv/bin/python ]; then
  echo "==> checking servers"
  .venv/bin/python cli.py health || true
fi

echo
echo "Run the web UI:"
echo "  .venv/bin/uvicorn server:app --host ${UI_HOST} --port ${UI_PORT}"
echo "  open http://${UI_HOST}:${UI_PORT}"
echo
echo "CLI:"
echo "  .venv/bin/python cli.py video \"a samurai in a dark forest\" --duration 4 --steps 10"
echo "  .venv/bin/python cli.py image \"a lighthouse at dawn\" --size 1024x1024"

if [ "$START" -eq 1 ]; then
  echo
  echo "==> starting web UI on ${UI_HOST}:${UI_PORT}"
  exec .venv/bin/uvicorn server:app --host "$UI_HOST" --port "$UI_PORT"
fi
