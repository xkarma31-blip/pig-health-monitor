#!/bin/sh
# Durable reboot breadcrumb. Keeps a tiny append-only record with the kernel
# boot id and power clues so a reset can be classified after the fact.
#
# Three traps this script exists to avoid:
#
#  1. The Pi has NO RTC. The wall clock starts several minutes behind on every
#     boot and is corrected by NTP later, so journal timestamps of consecutive
#     boots overlap and cannot be used to order events across a reset. The
#     kernel boot id can be trusted, so every fact below is keyed on it and
#     "previous boot" always means journalctl -b -1 (previous boot id), never
#     "the boot whose timestamps look earlier". The measured clock jump of the
#     previous boot is written out so the overlap is visible, not guessed.
#
#  2. A hard reset (power cut, brownout, reset button) produces NO shutdown
#     sequence in the journal. A clean shutdown always leaves "Reached target
#     Shutdown" / "Powering off" / "Unmounting" lines. Recording that verdict
#     per boot turns "we cannot tell why it reset" into a countable series.
#     The verdict for a boot is written during the NEXT boot, because a boot
#     cannot know it ended cleanly until it has ended.
#
#  3. journald only retains the current boot on this Pi, so the breadcrumb
#     file is the durable copy. The legacy "=== boot <utc> boot_id=<id> ==="
#     header is kept byte-compatible; the richer record lives under a
#     separate "--- boot detail boot_id=<id> ---" marker so old and new
#     entries can be parsed independently.
#
# Idempotent per boot id: if this boot already has a detail marker, nothing
# is appended, so the detail-marker count stays equal to the number of boots.
set -u
DEST="${PIGPULSE_REBOOT_LOG:-/home/pigpulse/.local/state/pigpulse/reboot-log.txt}"
mkdir -p "$(dirname "$DEST")"

BOOT_ID="$(cat /proc/sys/kernel/random/boot_id)"

# Already recorded this boot? Then nothing to add.
if grep -aq "boot detail boot_id=$BOOT_ID" "$DEST" 2>/dev/null; then
  exit 0
fi

# The legacy header may already exist for this boot id (written by an older
# version of this script). Only write it when it is missing, so the number of
# "=== boot" headers stays equal to the number of boots.
HAVE_LEGACY=0
if grep -aq "=== boot .* boot_id=$BOOT_ID ===" "$DEST" 2>/dev/null; then
  HAVE_LEGACY=1
fi

# The systemd unit runs this script as root, which leaves the log root-owned
# and blocks a manual pigpulse run from appending to it. Keep the file owned
# by pigpulse and group-writable so both root (unit) and pigpulse (manual
# backfill) can append. Both operations are best-effort: they fail harmlessly
# when the script runs unprivileged.
chown pigpulse:pigpulse "$DEST" 2>/dev/null || true
chmod 0664 "$DEST" 2>/dev/null || true

# Monotonic timestamps print as "[  2125.107497] host ..." - strip the bracket.
mono_of() { sed -E 's/^\[[[:space:]]*([0-9.]+)\].*/\1/'; }

# --- this boot ----------------------------------------------------------
NOW_UTC="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
FIRST_ISO="$(journalctl -b 0 --no-pager -o short-iso 2>/dev/null | head -n 1 | cut -d' ' -f1)"
FIRST_MONO="$(journalctl -b 0 --no-pager -o short-monotonic 2>/dev/null | head -n 1 | mono_of)"

# --- previous boot (by boot id, not by timestamp) ------------------------
PREV_ID="$(journalctl --list-boots --no-pager 2>/dev/null | awk '$1=="-1"{print $2}')"
PREV_COUNT="$(journalctl -b -1 --no-pager -o cat 2>/dev/null | wc -l | tr -d ' ')"
PREV_FIRST_ISO="$(journalctl -b -1 --no-pager -o short-iso 2>/dev/null | head -n 1 | cut -d' ' -f1)"
PREV_LAST_ISO="$(journalctl -b -1 --no-pager -o short-iso 2>/dev/null | tail -n 1 | cut -d' ' -f1)"
PREV_FIRST_MONO="$(journalctl -b -1 --no-pager -o short-monotonic 2>/dev/null | head -n 1 | mono_of)"
PREV_LAST_MONO="$(journalctl -b -1 --no-pager -o short-monotonic 2>/dev/null | tail -n 1 | mono_of)"
PREV_SHUTDOWN="$(journalctl -b -1 --no-pager -o cat 2>/dev/null \
  | grep -aiE 'Reached target (Shutdown|Reboot|Power Off)|Powering off|Unmounting |systemd-shutdown' \
  | tail -n 1)"
PREV_KERNEL="$(journalctl -b -1 -k --no-pager -o short-iso 2>/dev/null | tail -n 5)"

if [ -z "$PREV_ID" ] || [ "$PREV_COUNT" = "0" ]; then
  PREV_CLEAN="unknown (no previous journal retained)"
else
  if [ -n "$PREV_SHUTDOWN" ]; then
    PREV_CLEAN="yes (shutdown sequence present)"
  else
    PREV_CLEAN="NO (hard reset - no shutdown sequence)"
  fi
fi

# Wall-clock span vs monotonic span of the previous boot. The difference is
# the clock correction applied mid-boot by NTP (the Pi has no RTC).
CLOCK_JUMP="unknown"
if [ -n "$PREV_FIRST_ISO" ] && [ -n "$PREV_LAST_ISO" ] \
   && [ -n "$PREV_FIRST_MONO" ] && [ -n "$PREV_LAST_MONO" ]; then
  W_FIRST="$(date -d "$PREV_FIRST_ISO" +%s 2>/dev/null)"
  W_LAST="$(date -d "$PREV_LAST_ISO" +%s 2>/dev/null)"
  if [ -n "$W_FIRST" ] && [ -n "$W_LAST" ]; then
    CLOCK_JUMP="$(awk -v a="$W_FIRST" -v b="$W_LAST" \
      -v m1="$PREV_FIRST_MONO" -v m2="$PREV_LAST_MONO" \
      'BEGIN{printf "%d s (wall %.0f s vs monotonic %.0f s)", (b-a)-(m2-m1), b-a, m2-m1}')"
  fi
fi

{
  if [ "$HAVE_LEGACY" -eq 0 ]; then
    printf '=== boot %s boot_id=%s ===\n' "$NOW_UTC" "$BOOT_ID"
    printf 'uptime: %s\n' "$(uptime)"
    printf 'throttled: %s\n' "$(vcgencmd get_throttled 2>/dev/null || echo unavailable)"
    dmesg 2>/dev/null | grep -iE 'reboot|restart|power|watchdog|under.?volt|brownout' | tail -12
  fi

  printf -- '--- boot detail boot_id=%s recorded_at=%s ---\n' "$BOOT_ID" "$NOW_UTC"
  printf 'boot_first_journal: %s (monotonic %s s)\n' "$FIRST_ISO" "$FIRST_MONO"
  printf 'clock_at_record: %s (no RTC - clock may be behind until NTP sync)\n' "$NOW_UTC"
  printf 'prev_boot_id: %s\n' "${PREV_ID:-none}"
  printf 'prev_boot_journal_lines: %s\n' "$PREV_COUNT"
  printf 'prev_boot_first_journal: %s (monotonic %s s)\n' \
    "${PREV_FIRST_ISO:-none}" "${PREV_FIRST_MONO:-none}"
  printf 'prev_boot_last_journal: %s (monotonic %s s)\n' \
    "${PREV_LAST_ISO:-none}" "${PREV_LAST_MONO:-none}"
  printf 'prev_boot_clean: %s\n' "$PREV_CLEAN"
  printf 'prev_boot_shutdown_marker: %s\n' "${PREV_SHUTDOWN:-none}"
  printf 'prev_boot_clock_jump: %s\n' "$CLOCK_JUMP"
  printf 'prev_boot_last_kernel:\n%s\n' "${PREV_KERNEL:-none}"
  printf 'this_boot_power_clues:\n'
  dmesg 2>/dev/null \
    | grep -aiE 'brownout|under.?volt|throttl|poweroff|power down|power supply|watchdog.*(timeout|reset)|reset reason' \
    | tail -12
  printf 'this_boot_last_kernel:\n'
  dmesg 2>/dev/null | tail -5
} >> "$DEST" 2>&1
