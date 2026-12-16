#!/usr/bin/env python3
"""Regression test: a failed MLX90640 init must not leak a file descriptor.

Measured on the Pi (2026-11-29): pigpulse-thermal reached 1023/1024 open FDs,
1014 of them on /dev/i2c-1 - one per failed sensor init - until the whole web
server hung with EMFILE and the cough pipeline was falsely reported dead.

Cause: the vendored Mlx9064x.__init__ opens smbus2.SMBus(channel) and then
raises on a dead bus, so the half-built device (and the FD it owns) is
unreachable and can never be closed.

    cd backend/thermal-pi && python3 -m unittest tests.test_mlx_fd_leak -v
"""

from __future__ import annotations

import contextlib
import errno
import io
import os
import sys
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import mlx_reader  # noqa: E402


def _fd_count() -> int:
    return len(os.listdir("/proc/self/fd"))


class FakeBus:
    """Stand-in for smbus2.SMBus - owns a real FD so leaks are countable."""

    def __init__(self, fd: int):
        self.fd = fd
        self.closed = False

    def close(self):
        if not self.closed:
            os.close(self.fd)
            self.closed = True


class FakeHw:
    """Stand-in for mlx.hw_rpi_gpio_i2chw.HwRpiI2cHw (opens one bus FD)."""

    def __init__(self, channel=1):
        if isinstance(channel, str) and channel.startswith("I2C-"):
            channel = int(channel[4:])
        self.channel = channel
        self.i2c = FakeBus(os.open("/dev/null", os.O_RDONLY))

    def connect(self):
        pass

    def get_sensor_type(self, addr):
        raise OSError(errno.EREMOTEIO, "Remote I/O error")


class _CalcParams:
    """Passes validate_calibration(): 768 distinct alphas, sane IDs/VDD."""

    Id0 = 0x1234
    Id1 = 0x5678
    Id2 = 0x9ABC
    alpha = [i / 768.0 for i in range(768)]
    Vdd_25 = -15000


class FakeMlx9064x:
    """Mirrors the vendored driver: builds its HAL, then raises.

    With fail=False it behaves like a healthy sensor.
    """

    fail = True
    buses = []

    def __init__(self, hw, i2c_addr=0x33, frame_rate=2.0):
        if isinstance(hw, str):
            from mlx.hw_rpi_gpio_i2chw import HwRpiI2cHw
            self.hw = HwRpiI2cHw(hw)
        else:
            self.hw = hw
        FakeMlx9064x.buses.append(self.hw.i2c)
        self.i2c_addr = i2c_addr
        self.calc_params = _CalcParams()
        self.emissivity = 1.0
        if FakeMlx9064x.fail:
            raise OSError(errno.EREMOTEIO, "Remote I/O error")

    def init(self):
        pass


def _install_fake_driver(fail: bool = True):
    FakeMlx9064x.fail = fail
    FakeMlx9064x.buses = []

    mlx_pkg = types.ModuleType("mlx")
    mlx_pkg.__path__ = []
    hw_mod = types.ModuleType("mlx.hw_rpi_gpio_i2chw")
    hw_mod.HwRpiI2cHw = FakeHw
    dev_mod = types.ModuleType("mlx.mlx90640")
    dev_mod.Mlx9064x = FakeMlx9064x
    mlx_pkg.hw_rpi_gpio_i2chw = hw_mod
    mlx_pkg.mlx90640 = dev_mod
    sys.modules["mlx"] = mlx_pkg
    sys.modules["mlx.hw_rpi_gpio_i2chw"] = hw_mod
    sys.modules["mlx.mlx90640"] = dev_mod
    mlx_reader._mlx = None
    mlx_reader._import_err = None


class FailedInitFdLeakTests(unittest.TestCase):

    def setUp(self):
        _install_fake_driver(fail=True)
        self.reader = mlx_reader.MlxReader(bus="/dev/i2c-1", addr=0x33,
                                            refresh_hz=4.0)

    def _init_quietly(self) -> bool:
        with contextlib.redirect_stdout(io.StringIO()):
            return self.reader.init()

    def test_failed_init_does_not_leak_file_descriptors(self):
        before = _fd_count()
        for _ in range(5):
            self.assertFalse(self._init_quietly())
        after = _fd_count()
        self.assertEqual(
            before, after,
            f"5 failed sensor inits leaked {after - before} file descriptor(s)")

    def test_failed_init_leaves_no_device_behind(self):
        self.assertFalse(self._init_quietly())
        self.assertIsNone(self.reader.dev)
        self.assertFalse(self.reader.ready)
        self.assertTrue(FakeMlx9064x.buses, "fake driver built no bus")
        for bus in FakeMlx9064x.buses:
            self.assertTrue(bus.closed, "a bus FD was left open")


class ReinitFdHygieneTests(unittest.TestCase):
    """A healthy sensor must keep exactly one bus open across re-inits."""

    def setUp(self):
        _install_fake_driver(fail=False)
        self.reader = mlx_reader.MlxReader(bus="/dev/i2c-1", addr=0x33,
                                            refresh_hz=4.0)

    def _init_quietly(self) -> bool:
        with contextlib.redirect_stdout(io.StringIO()):
            return self.reader.init()

    def test_reinit_keeps_one_bus_open_and_closes_the_previous(self):
        before = _fd_count()
        self.assertTrue(self._init_quietly())
        self.assertIsNotNone(self.reader.dev)
        first = FakeMlx9064x.buses[-1]
        self.assertFalse(first.closed, "bus closed while the sensor is live")

        self.assertTrue(self._init_quietly())
        self.assertTrue(first.closed, "previous bus was not closed on re-init")
        self.assertEqual(_fd_count(), before + 1,
                         "re-init must keep exactly one bus FD open")


if __name__ == "__main__":
    unittest.main()
