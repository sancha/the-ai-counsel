#!/usr/bin/env bash
# Start The AI Counsel in single-port production mode (UI + API on 127.0.0.1:8001)
# ready for a Cloudflare Tunnel (e.g. https://counsel.sanchalabs.com).
#
# Usage:
#   ./scripts/start-tunnel-host.sh            # build frontend if missing, then start
#   ./scripts/start-tunnel-host.sh --rebuild  # force-rebuild frontend bundle first
#
# Optional: set CLOUDFLARE_TUNNEL_TOKEN in your shell or .env to launch `cloudflared`
# alongside the backend (otherwise run `cloudflared` separately or as a system service).

set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

REBUILD=false
for arg in "$@"; do
  if [ "$arg" = "--rebuild" ]; then
    REBUILD=true
  fi
done

if [ -f .env ]; then
  set -a
  # shellcheck disable=SC1091
  . ./.env
  set +a
fi

PORT_BACKEND="${PORT_BACKEND:-8001}"
FRONTEND_DIST_DIR="${FRONTEND_DIST_DIR:-$ROOT_DIR/frontend/dist}"

if [ "$REBUILD" = true ] || [ ! -f "$FRONTEND_DIST_DIR/index.html" ]; then
  echo "Building frontend bundle..."
  if [ ! -d "$ROOT_DIR/frontend/node_modules" ]; then
    npm install --prefix "$ROOT_DIR/frontend"
  fi
  npm run build --prefix "$ROOT_DIR/frontend"
fi

# Ensure same-origin API calls when accessed over HTTPS via Cloudflare Tunnel
cat > "$FRONTEND_DIST_DIR/config.js" <<'EOF'
window.__AI_COUNSEL_CONFIG__ = {
  apiUrl: "",
};
EOF

TUNNEL_PID=""
cleanup() {
  if [ -n "$TUNNEL_PID" ] && kill -0 "$TUNNEL_PID" 2>/dev/null; then
    kill "$TUNNEL_PID" 2>/dev/null || true
  fi
}
trap cleanup EXIT INT TERM

if [ -n "${CLOUDFLARE_TUNNEL_TOKEN:-}" ]; then
  if command -v cloudflared >/dev/null 2>&1; then
    echo "Starting cloudflared tunnel connector..."
    cloudflared tunnel --no-autoupdate run --token "$CLOUDFLARE_TUNNEL_TOKEN" &
    TUNNEL_PID=$!
  else
    echo "Warning: CLOUDFLARE_TUNNEL_TOKEN is set, but 'cloudflared' is not installed."
  fi
fi

echo "Starting The AI Counsel (UI + API) on http://127.0.0.1:${PORT_BACKEND} ..."
export FRONTEND_DIST_DIR
export PORT_BACKEND
export LLM_COUNCIL_BIND_HOST="${LLM_COUNCIL_BIND_HOST:-127.0.0.1}"

exec uv run python -m backend.main
