#!/bin/sh
# Durable reboot breadcrumb. journald only retains the current boot on this Pi,
# so keep a tiny append-only record with the kernel boot id and power clues.
set -u
DEST=/home/pigpulse/.local/state/pigpulse/reboot-log.txt
mkdir -p "$(dirname "$DEST")"
{
  printf '=== boot %s boot_id=%s ===\n' \
    "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$(cat /proc/sys/kernel/random/boot_id)"
  printf 'uptime: %s\n' "$(uptime)"
  printf 'throttled: %s\n' "$(vcgencmd get_throttled 2>/dev/null || echo unavailable)"
  dmesg 2>/dev/null | grep -iE 'reboot|restart|power|watchdog|under.?volt|brownout' | tail -12
} >> "$DEST" 2>&1
