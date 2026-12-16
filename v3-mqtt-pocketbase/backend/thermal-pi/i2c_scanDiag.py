#!/usr/bin/env python3
"""
I2C bus scanner — port of ESP32 i2c_scanDiag / i2c_scanAddrs.

Uses only the stdlib (fcntl + I2C_SLAVE) so it runs before any MLX driver
is installed. On Raspberry Pi: python3 i2c_scanDiag.py [/dev/i2c-1]
"""

from __future__ import annotations

import argparse
import fcntl
import os
import sys

I2C_SLAVE = 0x0703  # linux/i2c-dev.h

# 2026-11-29: a zero-length write returns 0 without clocking an address, so it
# cannot observe a NACK. Measured on the Pi: with b"" every address "ACKed" on
# /dev/i2c-21 while the same addresses raised on /dev/i2c-1 - the probe was
# measuring the adapter, not the bus. One real byte is the smallest write that
# reaches the wire.
PROBE_BYTE = b"\x00"

# A 2-wire bus with more than a handful of responders is shorted, not
# populated: a stuck-low SDA makes all 112 addresses look ACKed (measured
# 2026-11-29 on /dev/i2c-1, 112/112 answering 0x00).
MAX_PLAUSIBLE_DEVICES = 8

# From config.h / sensors.cpp
MLX90640_ADDR = 0x33
SCAN_LO = 0x08
SCAN_HI = 0x77  # inclusive


def scan_bus(bus_path: str) -> list[int]:
    found: list[int] = []
    if not os.path.exists(bus_path):
        raise FileNotFoundError(
            f"{bus_path} not found — enable I2C "
            f"(raspi-config → Interface Options → I2C) and check dtparam=i2c_arm=on"
        )
    fd = os.open(bus_path, os.O_RDWR)
    try:
        for addr in range(SCAN_LO, SCAN_HI + 1):
            try:
                fcntl.ioctl(fd, I2C_SLAVE, addr)
                os.write(fd, PROBE_BYTE)
                found.append(addr)
            except OSError:
                continue
    finally:
        os.close(fd)
    return found


def bus_fault(found: list[int]) -> bool:
    """True when the responder count is physically implausible."""
    return len(found) > MAX_PLAUSIBLE_DEVICES


def describe(found: list[int]) -> str:
    """One-line summary for /health. Never lists a shorted bus as devices."""
    if bus_fault(found):
        return f"BUS FAULT ({len(found)}/112 ACK - SDA held low?)"
    return " ".join(f"0x{a:02X}" for a in found) or "-"


def verdict(found: list[int]) -> str:
    if bus_fault(found):
        return (
            f"BUS FAULT - {len(found)} of 112 addresses answered at once.\n"
            "  A working I2C bus has one or two devices. This means SDA is being\n"
            "  held low: a short to GND, SDA/GND swapped, or a latched sensor.\n"
            "  Unplug the sensor and scan again - if every address still answers,\n"
            "  the short is on the Pi side (header pin 3 or its pull-up)."
        )
    if MLX90640_ADDR in found:
        return (
            f"MLX90640 PRESENT at 0x{MLX90640_ADDR:02X} - wiring OK\n"
            f"I2C pins for Pi 4B: SDA=pin3 (GPIO2), SCL=pin5 (GPIO3)"
        )
    return (
        "MLX90640 MISSING - check:\n"
        "  3V3 power, GND,\n"
        "  SDA->pin3 / SCL->pin5 (not swapped),\n"
        "  4.7k pull-ups SDA->3V3 and SCL->3V3\n"
        f"  Expected ACK at 0x{MLX90640_ADDR:02X}"
    )


def main() -> int:
    p = argparse.ArgumentParser(description="PigPulse Pi I2C scan")
    p.add_argument("bus", nargs="?", default="/dev/i2c-1")
    args = p.parse_args()

    print(f"[I2C] Scanning {args.bus} ...")
    try:
        found = scan_bus(args.bus)
    except FileNotFoundError as e:
        print(f"[I2C] ERROR: {e}", file=sys.stderr)
        return 2
    except PermissionError:
        print(
            f"[I2C] Permission denied on {args.bus} — "
            f"usermod -aG i2c $USER  (then re-login), or run with sudo",
            file=sys.stderr,
        )
        return 3

    if bus_fault(found):
        print(f"[I2C] {len(found)} of {SCAN_HI - SCAN_LO + 1} addresses answered")
    else:
        for addr in found:
            print(f"[I2C] ACK at 0x{addr:02X}")
        print(f"[I2C] {len(found)} device(s) found")
    print(verdict(found))
    return 0 if (MLX90640_ADDR in found and not bus_fault(found)) else 1


if __name__ == "__main__":
    sys.exit(main())
