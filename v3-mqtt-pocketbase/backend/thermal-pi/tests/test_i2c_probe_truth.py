"""The I2C probe must not be able to lie about what is on the bus.

Two independent falsehoods were measured on the Pi on 2026-11-29:

1. A zero-length write never reaches the wire. `os.write(fd, b"")` returns 0
   without clocking an address, so on some adapters (/dev/i2c-21) every
   address "ACKed" while on others (/dev/i2c-1) every address raised. The
   probe result depended on the adapter, not on the hardware.

2. A shorted/stuck-low SDA line makes every address look ACKed. Measured on
   /dev/i2c-1 after the 10:00 reboot: 112/112 addresses answered 0x00, and
   /health reported "MLX90640 PRESENT at 0x33 - wiring OK" on a bus that had
   no working device on it at all.

So: the probe must transfer at least one byte, and an implausible number of
responders must be reported as a BUS FAULT rather than as devices.
"""

from __future__ import annotations

import contextlib
import errno
import io
import pathlib
import sys
import unittest
from unittest import mock

BACKEND = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

import i2c_scanDiag  # noqa: E402
import mlx_reader  # noqa: E402

ALL_ADDRS = list(range(i2c_scanDiag.SCAN_LO, i2c_scanDiag.SCAN_HI + 1))


class _FakeBus:
    """A /dev/i2c-N stand-in that records every write payload."""

    def __init__(self, ack_addrs):
        self.ack_addrs = set(ack_addrs)
        self.payloads = []
        self.addr = None

    def open(self, path, flags):
        return 7

    def close(self, fd):
        pass

    def ioctl(self, fd, request, addr):
        self.addr = addr
        return 0

    def write(self, fd, payload):
        self.payloads.append(bytes(payload))
        if self.addr in self.ack_addrs:
            return len(payload)
        raise OSError(errno.EREMOTEIO, "Remote I/O error")


def _patch_bus(fake):
    return (
        mock.patch.object(i2c_scanDiag.os, "open", fake.open),
        mock.patch.object(i2c_scanDiag.os, "close", fake.close),
        mock.patch.object(i2c_scanDiag.os, "write", fake.write),
        mock.patch.object(i2c_scanDiag.os.path, "exists", lambda p: True),
        mock.patch.object(i2c_scanDiag.fcntl, "ioctl", fake.ioctl),
    )


class ScanBusTest(unittest.TestCase):
    def test_probe_transfers_at_least_one_byte(self):
        """A zero-length write is not a transaction and cannot see a NACK."""
        fake = _FakeBus([0x33])
        patches = _patch_bus(fake)
        for p in patches:
            p.start()
        try:
            found = i2c_scanDiag.scan_bus("/dev/i2c-1")
        finally:
            for p in patches:
                p.stop()

        self.assertEqual([0x33], found)
        self.assertTrue(fake.payloads, "the probe never wrote to the bus")
        self.assertTrue(
            all(len(p) >= 1 for p in fake.payloads),
            f"probe wrote empty payload(s): {fake.payloads[:3]}",
        )

    def test_only_acking_addresses_are_reported(self):
        fake = _FakeBus([0x33, 0x50])
        patches = _patch_bus(fake)
        for p in patches:
            p.start()
        try:
            found = i2c_scanDiag.scan_bus("/dev/i2c-1")
        finally:
            for p in patches:
                p.stop()

        self.assertEqual([0x33, 0x50], found)

    def test_stuck_low_bus_is_not_reported_as_112_devices(self):
        """Every address ACKing means SDA is held low, not that 112 chips exist."""
        fake = _FakeBus(ALL_ADDRS)
        patches = _patch_bus(fake)
        for p in patches:
            p.start()
        try:
            found = i2c_scanDiag.scan_bus("/dev/i2c-1")
        finally:
            for p in patches:
                p.stop()

        self.assertEqual(112, len(found))
        self.assertTrue(i2c_scanDiag.bus_fault(found))
        text = i2c_scanDiag.describe(found)
        self.assertIn("BUS FAULT", text)
        self.assertNotIn("0x33", text)

    def test_verdict_does_not_promise_wiring_is_ok_on_a_bus_fault(self):
        verdict = i2c_scanDiag.verdict(ALL_ADDRS)
        self.assertIn("BUS FAULT", verdict)
        self.assertNotIn("wiring OK", verdict)

    def test_verdict_still_identifies_a_real_sensor(self):
        verdict = i2c_scanDiag.verdict([0x33])
        self.assertIn("PRESENT", verdict)
        self.assertNotIn("BUS FAULT", verdict)

    def test_describe_lists_a_plausible_bus(self):
        self.assertEqual("0x33", i2c_scanDiag.describe([0x33]))
        self.assertEqual("-", i2c_scanDiag.describe([]))

    def test_cli_does_not_report_a_bus_fault_as_devices(self):
        """The summary line must not say '112 device(s) found' on a shorted bus."""
        buf = io.StringIO()
        with mock.patch.object(i2c_scanDiag, "scan_bus", lambda b: list(ALL_ADDRS)), \
                mock.patch.object(sys, "argv", ["i2c_scanDiag.py", "/dev/i2c-1"]), \
                contextlib.redirect_stdout(buf):
            rc = i2c_scanDiag.main()
        out = buf.getvalue()
        self.assertNotIn("device(s) found", out)
        self.assertIn("BUS FAULT", out)
        self.assertEqual(1, rc, "a bus fault must not exit 0")


class I2cAckTest(unittest.TestCase):
    def test_ack_probe_transfers_at_least_one_byte(self):
        """Same defect as scan_bus: an empty write cannot detect a NACK."""
        payloads = []
        state = {"addr": None}

        def fake_open(path, flags):
            return 9

        def fake_write(fd, payload):
            payloads.append(bytes(payload))
            return len(payload)

        def fake_ioctl(fd, request, addr):
            state["addr"] = addr
            return 0

        with mock.patch.object(mlx_reader.os.path, "exists", lambda p: True), \
                mock.patch.object(mlx_reader.os, "open", fake_open), \
                mock.patch.object(mlx_reader.os, "close", lambda fd: None), \
                mock.patch.object(mlx_reader.os, "write", fake_write), \
                mock.patch("fcntl.ioctl", fake_ioctl):
            acked, why = mlx_reader.i2c_ack("/dev/i2c-1", 0x33)

        self.assertTrue(acked, why)
        self.assertTrue(payloads, "i2c_ack never wrote to the bus")
        self.assertTrue(
            all(len(p) >= 1 for p in payloads),
            f"i2c_ack wrote empty payload(s): {payloads}",
        )

    def test_acked_fault_text_does_not_promise_power_is_fine(self):
        """A shorted bus ACKs too, so an ACK must not be read as 'power is OK'."""
        exc = OSError(errno.EIO, "Input/output error")
        with mock.patch.object(mlx_reader, "i2c_ack", lambda bus, addr: (True, "ACK")):
            text = mlx_reader.explain_init_error(exc, "/dev/i2c-1", 0x33)
        self.assertNotIn("power and ground are fine", text)
        self.assertIn("stuck", text.lower())


class SdaBusIdentityTest(unittest.TestCase):
    """The stuck-low measurement belongs to I2C-1 (GPIO2), and to no other bus.

    The check used to be a substring test (`"i2c-1" in bus`), so /dev/i2c-10
    and /dev/i2c-11 were treated as the wedged bus too. Those are different
    buses on different pins: a healthy sensor on one of them was refused
    before it was ever opened.
    """

    @staticmethod
    def _stub_pinctrl(stdout="2: a0    pu | lo // GPIO2 = SDA1"):
        import subprocess

        class Result:
            pass

        Result.stdout = stdout
        return mock.patch.object(subprocess, "run", lambda *a, **k: Result())

    def test_i2c_1_is_still_checked(self):
        with self._stub_pinctrl():
            self.assertTrue(mlx_reader._sda_stuck_low("/dev/i2c-1"))
            self.assertTrue(mlx_reader._sda_stuck_low("i2c-1"))

    def test_other_buses_are_not_treated_as_the_wedged_bus(self):
        with self._stub_pinctrl():
            for bus in ("/dev/i2c-10", "/dev/i2c-11", "/dev/i2c-20",
                        "/dev/i2c-21"):
                self.assertFalse(mlx_reader._sda_stuck_low(bus), bus)


if __name__ == "__main__":
    unittest.main()
