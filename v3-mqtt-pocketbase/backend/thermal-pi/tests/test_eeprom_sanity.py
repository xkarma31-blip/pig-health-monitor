#!/usr/bin/env python3
"""Regression tests for the EEPROM bus-fault guard in mlx_reader.py.

No hardware needed. Run from backend/thermal-pi:
    python3 -m pytest tests/test_eeprom_sanity.py -v

2026-11-29: the Pi measured all-zero EEPROM words while GPIO2 (SDA) read
`lo` with its pull-up enabled. The old consensus reader voted those zeros in
as calibration; validate_calibration then emitted the misleading
"CALIBRATION REJECTED" text. These tests lock in a named bus-fault error.
"""
from __future__ import annotations

import struct
import sys
import types
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import mlx_reader  # noqa: E402


def _words() -> list[int]:
    """A structurally plausible 832-word EEPROM image."""
    w = [0x1234] * 832
    w[0x0C] = 0x1901  # Melexis datasheet Table 8
    w[0x0F] = 0xBE33
    w[0x33] = 0x6840  # Vdd_25 field non-zero
    for i in range(0x40, 0x40 + 32):
        w[i] = 0x2000 + i
    return w


def _fake_module(reads: list[list[int]]):
    """Build a throwaway module so the patch is installed fresh each test."""

    class FakeEEPROM:
        eeprom_size = 1664  # 832 words * 2 bytes

        def __init__(self):
            self.i = 0
            self.eeprom: list[int] | None = None
            self.device = types.SimpleNamespace(
                i2c_addr=0x33,
                hw=types.SimpleNamespace(i2c_read=self._i2c_read),
            )

        def _i2c_read(self, addr, reg, count):
            assert addr == 0x33 and reg == 0x2400 and count == 1664
            data = reads[min(self.i, len(reads) - 1)]
            self.i += 1
            return struct.pack(">" + str(len(data)) + "H", *data), 0

        def extract_broken_pixels(self):
            pass

        def extract_outlier_pixels(self):
            pass

        def get_bad_pixels(self):
            pass

    return types.SimpleNamespace(Mlx90640EEPROM=FakeEEPROM), FakeEEPROM


def _run(reads: list[list[int]]) -> list[int]:
    module, cls = _fake_module(reads)
    mlx_reader._install_consensus_eeprom_read(module)
    obj = cls()
    obj.read_eeprom_from_device()
    assert obj.eeprom is not None
    return obj.eeprom


def test_all_zero_eeprom_is_named_bus_fault() -> None:
    """Measured Pi symptom: every EEPROM byte 0x00, SDA held low."""
    with pytest.raises(mlx_reader.CalibrationError, match="I2C BUS FAULT"):
        _run([[0x0000] * 832] * 5)


def test_all_sentinel_eeprom_is_named_bus_fault() -> None:
    with pytest.raises(mlx_reader.CalibrationError, match="I2C BUS FAULT"):
        _run([[0xFFFF] * 832] * 5)


def test_valid_eeprom_passes_sanity_check() -> None:
    gold = _words()
    assert _run([gold] * 5) == gold


def test_one_poisoned_read_does_not_corrupt_consensus() -> None:
    gold = _words()
    poison = [0xFFFF] * 832
    assert _run([gold, gold, poison, gold, gold]) == gold


def test_sda_stuck_low_is_detected(monkeypatch) -> None:
    """Measured Pi state: `pinctrl get 2` -> `pu | lo`."""
    import subprocess

    class Result:
        stdout = "2: a0    pu | lo // GPIO2 = SDA1"

    monkeypatch.setattr(subprocess, "run", lambda *a, **k: Result())
    assert mlx_reader._sda_stuck_low("/dev/i2c-1") is True


def test_sda_high_is_not_treated_as_stuck(monkeypatch) -> None:
    import subprocess

    class Result:
        stdout = "2: a0    pu | hi // GPIO2 = SDA1"

    monkeypatch.setattr(subprocess, "run", lambda *a, **k: Result())
    assert mlx_reader._sda_stuck_low("/dev/i2c-1") is False


def test_sda_check_skipped_on_other_buses() -> None:
    assert mlx_reader._sda_stuck_low("/dev/i2c-20") is False


def test_validate_calibration_rejects_collapsed_alpha() -> None:
    calc = types.SimpleNamespace(alpha=[0.0] * 768, Vdd_25=-16384)
    problems = mlx_reader.validate_calibration(
        types.SimpleNamespace(calc_params=calc)
    )
    assert any("alpha" in p for p in problems)
    assert any("Vdd_25" in p for p in problems)
