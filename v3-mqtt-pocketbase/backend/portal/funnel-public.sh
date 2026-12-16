#!/usr/bin/env bash
# Publish the PigPulse setup portal on the existing Tailscale Funnel.
#
# The Pi already publishes PocketBase at / and the thermal console at /live.
# This adds one-to-one mounts for the portal pages and API routes, so the
# public URL can configure the Pi WITHOUT a Tailscale client.
#
# WARNING (Master's explicit decision 2026-11-30): the portal has no login.
# Anyone on the internet will be able to scan for Wi-Fi networks and call
# /api/connect, which can drop the barn AP. Keep the `off` command handy.
#
# Usage (on the Pi, as pigpulse):
#   bash funnel-public.sh on     # add the mounts
#   bash funnel-public.sh off    # remove only these mounts, keep / and /live
set -euo pipefail

MOUNTS=(
  portal.html
  monitor
  api/status
  api/scan
  api/connect
  api/connect-result
  api/config
  api/chat
  api/skip
  api/pi
)

case "${1:-}" in
  on)
    for p in "${MOUNTS[@]}"; do
      sudo tailscale funnel --bg --https=443 --set-path="/${p}" "http://127.0.0.1:80/${p}"
    done
    ;;
  off)
    for p in "${MOUNTS[@]}"; do
      sudo tailscale funnel --bg --https=443 --set-path="/${p}" off
    done
    ;;
  *)
    echo "usage: $0 on|off" >&2
    exit 2
    ;;
esac

tailscale funnel status --json
