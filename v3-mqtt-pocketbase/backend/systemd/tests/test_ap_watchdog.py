#!/usr/bin/env python3
"""Regression tests for pigpulse-ap-watchdog.sh - no radio, no hostapd.

The Pi has no RTC: after every boot its wall clock is stale and jumps forward
when NTP lands. Measured 2026-11-28 20:40:57 +08 on the real Pi, the watchdog
read the +65 min clock step as a 4005 s stalled station and deauthenticated the
healthy ESP32-S3 barn mic (boots stayed 138, so it was a deauth, not a reset).

The watchdog therefore has to measure "how long has this station been stuck"
with a MONOTONIC clock, never with `date +%s`.

These tests drive the real shell script with mocked iw/hostapd_cli/ping/date
so the whole decision path runs without touching the radio.

    cd v3-mqtt-pocketbase/backend/systemd/tests && python3 -m unittest test_ap_watchdog -v
"""

from __future__ import annotations

import os
import pathlib
import stat
import subprocess
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
# PIGPULSE_AP_WATCHDOG_SCRIPT lets a scratch copy of the script be tested
# (used to prove a regression test fails against the pre-fix build).
SCRIPT = pathlib.Path(
    os.environ.get("PIGPULSE_AP_WATCHDOG_SCRIPT",
                   str(HERE.parent / "pigpulse-ap-watchdog.sh")))

MAC = "68:ee:8f:dd:31:3c"
RX_FROZEN = "14185296"


def _write_exec(path: pathlib.Path, body: str) -> None:
    path.write_text(body, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


class ApWatchdogHarness(unittest.TestCase):
    """Shared fake-radio fixture for the watchdog shell script."""

    def setUp(self):
        self.tmp = pathlib.Path(tempfile.mkdtemp(prefix="apwd-"))
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        self.state = self.tmp / "state"
        self.lease = self.tmp / "dnsmasq.leases"
        self.uptime = self.tmp / "uptime"
        self.date_file = self.tmp / "epoch"
        self.calls = self.tmp / "hostapd_calls.log"

        self.lease.write_text(
            f"1795903745 68:ee:8f:dd:31:3c 192.168.69.15 s3-mic-01 *\n",
            encoding="utf-8")
        self.uptime.write_text("1000.00\n", encoding="utf-8")
        self.date_file.write_text("1795903745\n", encoding="utf-8")
        self.calls.write_text("", encoding="utf-8")

        _write_exec(self.bin / "date", f"""#!/bin/sh
# Fake wall clock. The test rewrites this file to simulate an NTP step.
cat "{self.date_file}"
""")
        _write_exec(self.bin / "iw", f"""#!/bin/sh
case "$*" in
  *"get power_save"*) echo "Power save: off"; exit 0 ;;
  *"station dump"*)
    cat <<'EOF'
Station {MAC} (on wlan0)
\tinactive time:\t1000 ms
\trx bytes:\t{RX_FROZEN}
\ttx bytes:\t4242
\tauthorized:\tyes
\tassociated:\tyes
EOF
    exit 0 ;;
esac
exit 0
""")
        _write_exec(self.bin / "hostapd_cli", f"""#!/bin/sh
printf '%s\\n' "$*" >> "{self.calls}"
# `sta` returns nothing so the radio-degradation branch is skipped.
exit 0
""")
        _write_exec(self.bin / "ping", f"""#!/bin/sh
# exit code is driven by the marker file
if [ -e "{self.tmp}/ping_ok" ]; then exit 0; fi
exit 1
""")
        _write_exec(self.bin / "logger", """#!/bin/sh
cat >/dev/null
exit 0
""")
        _write_exec(self.bin / "systemctl", f"""#!/bin/sh
printf 'systemctl %s\\n' "$*" >> "{self.calls}"
exit 0
""")

    def tearDown(self):
        subprocess.run(["rm", "-rf", str(self.tmp)], check=False)

    # -- helpers ---------------------------------------------------------
    def _env(self) -> dict:
        env = dict(os.environ)
        env["PATH"] = f"{self.bin}:{env['PATH']}"
        env.update({
            "PIGPULSE_AP_IFACE": "wlan1",
            "PIGPULSE_AP_WATCH_MAC": MAC,
            "PIGPULSE_AP_CTRL_DIR": str(self.tmp / "ctrl"),
            "PIGPULSE_AP_STATE": str(self.state),
            "PIGPULSE_AP_LEASE_FILE": str(self.lease),
            "PIGPULSE_AP_DEG_STATE": str(self.tmp / "deg.count"),
            # Test seam: point the monotonic clock at a fake /proc/uptime.
            "PIGPULSE_AP_UPTIME_FILE": str(self.uptime),
            "PIGPULSE_AP_STUCK_S": "45",
        })
        return env

    def _run(self) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["bash", str(SCRIPT)],
            env=self._env(), capture_output=True, text=True, timeout=30)

    def _deauths(self) -> list[str]:
        return [ln for ln in self.calls.read_text(encoding="utf-8").splitlines()
                if "deauthenticate" in ln]

    def _set_wall_clock(self, epoch: int) -> None:
        self.date_file.write_text(f"{epoch}\n", encoding="utf-8")

    def _set_uptime(self, seconds: float) -> None:
        self.uptime.write_text(f"{seconds:.2f}\n", encoding="utf-8")

    def _client_alive(self) -> None:
        (self.tmp / "ping_ok").touch()

    def _client_dead(self) -> None:
        (self.tmp / "ping_ok").unlink(missing_ok=True)


class GhostStationTests(ApWatchdogHarness):

    def test_wall_clock_jump_does_not_evict_a_healthy_station(self):
        """NTP step must not be read as a 4005 s stall (the 2026-11-28 bug)."""
        self._client_alive()
        self._run()                       # first sighting: client alive
        self.assertTrue(self.state.exists(), "watchdog wrote no state")

        # 10 real seconds later the client stops answering ICMP and its rx
        # counter freezes - but the wall clock jumps +4005 s (NTP correction).
        self._client_dead()
        self._set_uptime(1010.0)
        self._set_wall_clock(1795903745 + 4005)
        self._run()

        self.assertEqual(
            self._deauths(), [],
            "a wall-clock step made the watchdog evict a live station")

    def test_real_stall_is_still_evicted(self):
        """The watchdog must still evict a genuinely frozen ghost station."""
        self._client_alive()
        self._run()

        self._client_dead()
        self._set_uptime(1100.0)          # 100 real seconds -> past STUCK_S
        self._set_wall_clock(1795903745 + 100)
        self._run()

        self.assertTrue(
            self._deauths(),
            "a genuinely stalled, unreachable station was not evicted")

    def test_moving_rx_counter_never_evicts(self):
        """A live-at-L2 station that only misses ICMP must not be evicted."""
        self._client_alive()
        self._run()

        self._client_dead()
        self._set_uptime(1100.0)
        self._set_wall_clock(1795903745 + 100)
        # rx bytes move: the client is alive at layer 2.
        rx = self.bin / "iw"
        rx.write_text(rx.read_text(encoding="utf-8").replace(
            RX_FROZEN, str(int(RX_FROZEN) + 4096)), encoding="utf-8")
        self._run()

        self.assertEqual(self._deauths(), [],
                         "a station whose rx counter is still moving was evicted")

    def test_clock_source_switch_reseeds_instead_of_evicting(self):
        """Losing /proc/uptime must not make the age jump by 100x."""
        self._client_alive()
        self._run()                     # state written with the uptime source

        self._client_dead()
        self.uptime.unlink()            # /proc/uptime suddenly unreadable
        self._set_wall_clock(1795903745 + 4005)
        self._run()

        self.assertEqual(
            self._deauths(), [],
            "a clock-source switch made the watchdog evict a live station")

    def test_wall_clock_fallback_still_evicts_a_real_stall(self):
        """Without /proc/uptime the fallback must keep working, same units."""
        self.uptime.unlink()            # fallback from the very first run
        self._client_alive()
        self._run()

        self._client_dead()
        self._set_wall_clock(1795903745 + 100)
        self._run()

        self.assertTrue(
            self._deauths(),
            "the wall-clock fallback never evicted a genuinely stalled station")


class ClockSourceTests(ApWatchdogHarness):

    def test_state_timestamp_is_not_a_wall_clock_epoch(self):
        """The state file must not carry a value a clock jump can inflate."""
        self._client_alive()
        self._run()
        self.assertTrue(self.state.exists())
        parts = self.state.read_text(encoding="utf-8").split()
        ts = int(float(parts[-1]))
        wall = int(self.date_file.read_text(encoding="utf-8").strip())
        self.assertGreater(
            abs(ts - wall), 60_000,
            "state timestamp is derived from the wall clock - an NTP step "
            "would inflate the stall age")


if __name__ == "__main__":
    unittest.main()
