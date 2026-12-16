#!/usr/bin/env python3
"""Unit tests for timestamp_guard.py — the canonical ingest-boundary guard.

Run from the repo root:
    python3 -m unittest discover -s backend/bridge/tests -v
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from timestamp_guard import (  # noqa: E402
    MILLIS,
    RELATIVE,
    SECONDS,
    classify,
    to_epoch_ms,
)

PI_MS = 1_794_617_427_727     # local_bridge.py:331  int(ANCHOR.now_ms())
DEST_S = 1_794_617_427        # mqtt_bridge.py:187  int(time.time())
FIRMWARE_UPTIME = 86_400      # firmware/src/main.cpp  millis()/1000


class TestClassify(unittest.TestCase):
    def test_shapes_seen_in_the_repo(self):
        self.assertEqual(classify(PI_MS), MILLIS)
        self.assertEqual(classify(DEST_S), SECONDS)
        self.assertEqual(classify(FIRMWARE_UPTIME), RELATIVE)

    def test_negative_and_zero_are_refused(self):
        self.assertEqual(classify(-1), "invalid")
        self.assertEqual(classify(0), "invalid")


class TestToEpochMs(unittest.TestCase):
    def test_seconds_to_millis(self):
        self.assertEqual(to_epoch_ms(DEST_S), DEST_S * 1000)

    def test_millis_unchanged(self):
        self.assertEqual(to_epoch_ms(PI_MS), PI_MS)

    def test_uptime_refused(self):
        with self.assertRaises(Exception):
            to_epoch_ms(FIRMWARE_UPTIME)

    def test_number_string_handle(self):
        self.assertEqual(to_epoch_ms(str(DEST_S)), DEST_S * 1000)


if __name__ == "__main__":
    unittest.main(verbosity=2)
