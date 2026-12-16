#!/usr/bin/env bash
# pigpulse-ap-watchdog.sh — keep the PigPulse AP's radio healthy.
#
# This runs every 30 s from pigpulse-ap-watchdog.timer. It handles THREE
# distinct failure modes, all measured on the real rig (not theory):
#
# ---------------------------------------------------------------------------
# 1. GHOST STATIONS
# brcmfmac in AP mode can keep a station entry alive after the client has
# actually gone away:
#
#     Station 68:ee:8f:dd:31:3c (on wlan0)
#         inactive time:  1000 ms      <- frozen, never moves
#         rx bytes:       11412257     <- frozen, never moves
#         authorized:     yes
#         associated:     yes
#         connected time: 420 seconds  <- keeps climbing
#
# While that entry exists the AP refuses a fresh association from the same
# MAC. The ESP32-S3 barn mic then loops on WL_CONNECT_FAILED and never gets
# an IP, so ArduinoOTA is unreachable. Evidence it is the AP and not the
# board: a full `systemctl restart hostapd` immediately produced
# DHCPDISCOVER/OFFER/REQUEST/ACK and a working stream.
# `iw dev wlan0 station del <mac>` does NOT clear it (returns 0, entry stays),
# so this uses hostapd's own deauthenticate.
#
# A client that is genuinely alive and merely idle would also show a frozen rx
# counter, so the deauth only fires when the client ALSO fails to answer ICMP.
#
# ---------------------------------------------------------------------------
# 2. SILENT RADIO DEGRADATION  (added 2026-11-11)
# MEASURED: over ~10 h the brcmfmac radio degraded until the AP's rate to the
# barn mic collapsed to 6 MBit/s (`rx_rate_info=60`) while the link was still
# "associated". The audio stream kept running but delivered only ~40% of the
# bytes the board was writing (the board itself reported bps=96063 with
# txd=0, i.e. it had handed every byte to the stack and the air ate them).
# The dashboard's audio chopped up — this was the "the audio stream cuts"
# symptom.
#
# A full Pi reboot cleared it and the link went straight back to 100%
# delivery. So the cure is to restart hostapd as soon as the degradation is
# visible, rather than waiting for a human to notice.
#
# Healthy readings for the barn mic: rx_rate_info 260..390 (26-39 MBit/s).
# Degraded: 60 (6 MBit/s). Threshold below.
#
# ---------------------------------------------------------------------------
# 3. AP POWER SAVE COMES BACK
# brcmfmac enables 802.11 power save on the AP interface at boot
# (`brcmf_cfg80211_set_power_mgmt: power save enabled`). A sleeping AP stalls
# and drops client traffic on a timer, which showed up as the ESP dropping
# off roughly every 60 s. pigpulse-ap-powersave.service sets it off at boot,
# but something can turn it back on, so this re-asserts it every 30 s.
set -u

# PIGPULSE-AP-HOLD — a deliberate AP outage is never interrupted.
# The local portal takes hostapd down for ~15 s to move the uplink's channel when
# a venue is chosen. A restart in the middle of that association drags the radio
# back to the AP's channel and the station can never finish (measured
# 2026-11-12: every portal connect timed out after 90 s for exactly this reason).
# The portal creates this file for the duration and removes it afterwards.
if [ -e /run/pigpulse/ap-hold ]; then
  exit 0
fi

IFACE="${PIGPULSE_AP_IFACE:-wlan1}"
MAC="${PIGPULSE_AP_WATCH_MAC:-68:ee:8f:dd:31:3c}"
CTRL_DIR="${PIGPULSE_AP_CTRL_DIR:-/var/run/hostapd}"
STATE="${PIGPULSE_AP_STATE:-/run/pigpulse-ap-watchdog.state}"
STUCK_S="${PIGPULSE_AP_STUCK_S:-45}"
LEASE_FILE="${PIGPULSE_AP_LEASE_FILE:-/var/lib/misc/dnsmasq.leases}"

# Monotonic clock source. The Pi has NO RTC: after every boot its wall clock
# is stale and steps forward when NTP lands. Measured 2026-11-28 20:40:57+08,
# the +65 min step made `date +%s` look like a 4005 s stalled station and the
# watchdog deauthenticated the healthy ESP32-S3 barn mic (boots stayed 138, so
# it was a deauth, not a reset). /proc/uptime never jumps, so the stall age
# must be measured with it.
UPTIME_FILE="${PIGPULSE_AP_UPTIME_FILE:-/proc/uptime}"

# Monotonic centiseconds since boot, tagged with its source ("u" = uptime,
# "w" = wall-clock fallback). Falls back to the wall clock only if
# /proc/uptime is unreadable; the tag makes sure the two clocks are never
# compared with each other (they live in different ranges).
mono_cs() {
  if [ -r "$UPTIME_FILE" ]; then
    local v
    v=$(awk '{printf "%d", $1 * 100}' "$UPTIME_FILE" 2>/dev/null || true)
    case "$v" in
      ''|*[!0-9]*) ;;
      *) printf 'u %s' "$v"; return 0 ;;
    esac
  fi
  # Fallback keeps the SAME unit (centiseconds) so a later switch cannot
  # multiply the measured age by 100.
  printf 'w %s' "$(( $(date +%s) * 100 ))"
}

# Radio health
MIN_RATE="${PIGPULSE_AP_MIN_RATE:-100}"      # rx_rate_info floor (6=broken, 260=healthy)
DEGRADED_RUNS="${PIGPULSE_AP_DEGRADED_RUNS:-3}"   # consecutive bad readings before acting
DEG_STATE="${PIGPULSE_AP_DEG_STATE:-/run/pigpulse-ap-degraded.count}"

log() { logger -t pigpulse-ap-watchdog -- "$*"; printf '%s\n' "$*"; }

# --- 3. re-assert power save ----------------------------------------------
if iw dev "$IFACE" get power_save 2>/dev/null | grep -qi "on"; then
    if iw dev "$IFACE" set power_save off 2>/dev/null; then
        log "AP power save was ON -> turned off again"
    fi
fi

# --- 2. radio degradation check -------------------------------------------
sta_out=$(hostapd_cli -p "$CTRL_DIR" -i "$IFACE" sta "$MAC" 2>/dev/null || true)
if [ -n "$sta_out" ] && echo "$sta_out" | grep -q "flags=.*AUTHORIZED"; then
    rate=$(echo "$sta_out" | grep -oE "^rx_rate_info=[0-9]+" | cut -d= -f2)
    if [ -n "$rate" ] && [ "$rate" -lt "$MIN_RATE" ]; then
        n=$(cat "$DEG_STATE" 2>/dev/null || echo 0)
        n=$((n + 1))
        echo "$n" > "$DEG_STATE"
        if [ "$n" -ge "$DEGRADED_RUNS" ]; then
            log "AP radio degraded: rx_rate_info=$rate (< $MIN_RATE) for ${n} checks -> restarting hostapd"
            rm -f "$DEG_STATE"
            rm -f /var/run/hostapd/$IFACE     # a failed start leaves a stale ctrl socket
            systemctl restart hostapd
            exit 0
        fi
    else
        rm -f "$DEG_STATE"
    fi
else
    rm -f "$DEG_STATE"
fi

# --- 1. ghost station check -----------------------------------------------
block=$(iw dev "$IFACE" station dump 2>/dev/null | grep -A12 "^Station $MAC " || true)
[ -z "$block" ] && { rm -f "$STATE"; exit 0; }   # no entry at all: nothing to do

rx=$(printf '%s\n' "$block" | awk '/rx bytes:/ {print $3; exit}')
[ -z "$rx" ] && exit 0

# is the client actually dead, or just quiet?
ip=$(awk -v m="$MAC" '$2 == m {print $3; exit}' "$LEASE_FILE" 2>/dev/null || true)
alive=0
if [ -n "$ip" ] && ping -c1 -W1 "$ip" >/dev/null 2>&1; then
    alive=1
fi

now=$(mono_cs)
now_src=${now%% *}
now_ts=${now##* }
prev_rx=""; prev_ts=0; prev_fmt=""
if [ -r "$STATE" ]; then read -r prev_fmt prev_rx prev_ts < "$STATE" || true; fi

# The state tag carries the clock source: "v3u" (uptime) or "v3w" (wall).
# A different tag means legacy state or a clock-source switch - either way the
# stored timestamp cannot be compared with the current clock, so re-seed it.
if [ "$prev_fmt" != "v3$now_src" ]; then
    printf 'v3%s %s %s\n' "$now_src" "$rx" "$now_ts" > "$STATE"
    exit 0
fi

if [ "$alive" -eq 1 ]; then
    printf 'v3%s %s %s\n' "$now_src" "$rx" "$now_ts" > "$STATE"
    exit 0
fi

if [ "$rx" != "$prev_rx" ]; then
    # Counter still moving -> the station is alive at L2, just not answering
    # ICMP right now. Reset the clock instead of evicting it.
    printf 'v3%s %s %s\n' "$now_src" "$rx" "$now_ts" > "$STATE"
    exit 0
fi

age=$(( now_ts - prev_ts ))            # centiseconds
if [ "$age" -lt 0 ]; then
    # Corrupt or reordered state: re-seed instead of acting on it.
    printf 'v3%s %s %s\n' "$now_src" "$rx" "$now_ts" > "$STATE"
    exit 0
fi
if [ "$age" -lt $((STUCK_S * 100)) ]; then
    exit 0
fi

# ghost confirmed: evict just this MAC, leave every other client alone
log "ghost station $MAC: rx frozen at $rx for $((age / 100))s, $ip unreachable -> deauthenticate"
if hostapd_cli -p "$CTRL_DIR" -i "$IFACE" deauthenticate "$MAC" >/dev/null 2>&1; then
    log "deauthenticate sent"
else
    # ctrl socket missing or the call failed: this is the recovery of last
    # resort. It drops every client briefly, so it is only reached when the
    # targeted eviction is impossible.
    log "hostapd_cli unavailable -> restarting hostapd"
    rm -f /var/run/hostapd/$IFACE
    systemctl restart hostapd
fi
rm -f "$STATE"
