#!/usr/bin/env bash
# Reproducible end-to-end test for tools/zone_guard.
#
#   bash tools/zone_guard/selftest.sh
#
# Starts a throw-away ValKey on 127.0.0.1:6399 and OpenResty on
# 127.0.0.1:18080, runs the full admission/state/concurrency suite, then
# tears both down.  Safe to run repeatedly.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
PORT="${ZP_TEST_PORT:-18080}"
VPPORT="${ZP_TEST_VALKEY_PORT:-6399}"
WORK="${ZP_TEST_WORK:-/tmp/zone_guard_test}"
SECRET="zone-guard-test-secret"
export ZP_SECRET="$SECRET"
export ZP_REDIS_HOST="127.0.0.1"
export ZP_REDIS_PORT="$VPPORT"
export ZP_REDIS_DB="${ZP_REDIS_DB:-0}"
export ZP_MAX_SAMPLES="${ZP_MAX_SAMPLES:-35}"

mkdir -p "$WORK/valkey" "$WORK/logs"

if fuser "${PORT}/tcp" >/dev/null 2>&1; then
  echo "killing stale listener on :$PORT" >&2
  fuser -k "${PORT}/tcp" >/dev/null 2>&1 || true
  sleep 0.5
fi

VALKEY_STARTED=0
if valkey-cli -p "$VPPORT" ping >/dev/null 2>&1; then
  echo "using existing ValKey on :$VPPORT"
else
  valkey-server --bind 127.0.0.1 --port "$VPPORT" --daemonize yes \
    --dir "$WORK/valkey" --save "" --appendonly no --protected-mode no \
    --pidfile "$WORK/valkey.pid" --logfile "$WORK/valkey.log"
  VALKEY_STARTED=1
fi
valkey-cli -p "$VPPORT" flushall >/dev/null

cat > "$WORK/nginx.conf" <<EOF
worker_processes 2;
error_log $WORK/logs/error.log info;
pid $WORK/nginx.pid;
events { worker_connections 256; }
http {
  lua_package_path "$ROOT/tools/zone_guard/lua/?.lua;;/usr/local/openresty/lualib/?.lua;;/usr/local/openresty/lualib/?/init.lua;;";
  lua_shared_dict zp_gate_store 10m;
  lua_shared_dict zp_gate_locks 1m;

  init_worker_by_lua_block {
    _G.ZP_SECRET = "zone-guard-test-secret"
    _G.ZP_REDIS_PORT = tostring($VPPORT)
    _G.ZP_REDIS_HOST = "127.0.0.1"
    _G.ZP_REDIS_DB = tostring($ZP_REDIS_DB)
    _G.ZP_MAX_SAMPLES = tostring($ZP_MAX_SAMPLES)
    require "pigpulse.zone_guard".init_worker()
  }

  server {
    listen 127.0.0.1:$PORT;
    client_max_body_size 64k;

    location / {
      content_by_lua_block { require "pigpulse.zone_guard".handle() }
    }
  }
}
EOF

openresty -p "$WORK" -c "$WORK/nginx.conf" -g 'daemon off;' \
  >"$WORK/logs/openresty.log" 2>&1 &
NGINX_PID=$!

cleanup() {
  kill "$NGINX_PID" 2>/dev/null || true
  if [ "$VALKEY_STARTED" = "1" ]; then
    valkey-cli -p "$VPPORT" shutdown nosave >/dev/null 2>&1 || true
  fi
}
trap cleanup EXIT

READY=0
for _ in $(seq 1 80); do
  if curl -sf "http://127.0.0.1:$PORT/health" >/dev/null 2>&1; then
    READY=1
    break
  fi
  sleep 0.1
done

if [ "$READY" != "1" ]; then
  echo "OpenResty did not become ready. Log tail:"
  tail -40 "$WORK/logs/error.log" 2>/dev/null || true
  exit 2
fi

export ZP_BASE="http://127.0.0.1:$PORT"
export ZP_VALKEY_PORT="$VPPORT"

python3 "$ROOT/tools/zone_guard/test/test_gateway.py"